"""scripts/check_action_pins.py: every pinned action is the release its comment names.

The workflows pin actions by commit and say which release that is in a comment. The script asks
the action's repository for that tag and compares. These tests run it offline: against small git
repositories they create (real `git ls-remote`, no network), against made-up answers, and against
the workflows of this repository as far as that goes without asking GitHub: that it finds every
`uses:` a YAML parser finds, and that each one has the form the comparison needs.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_action_pins.py"
_spec = importlib.util.spec_from_file_location("check_action_pins", SCRIPT)
pins = importlib.util.module_from_spec(_spec)
sys.modules["check_action_pins"] = pins  # dataclasses looks the module up while the class is made
_spec.loader.exec_module(pins)

IDENTITY = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]


def git(folder: Path, *arguments: str) -> str:
    done = subprocess.run(["git", *IDENTITY, *arguments], cwd=folder, capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.fixture
def remote(tmp_path, monkeypatch):
    """A folder that stands in for github.com, with the repository acme/tool: v1.0.0 is a plain
    tag on the first commit, v1.0.10 one on the second, v1.1.0 an annotated tag on the third, and
    a fourth commit has no tag. Returns the commits and the ID of the annotated tag object."""
    if not shutil.which("git"):
        if os.environ.get("CI"):
            pytest.fail("git is missing on a CI runner")
        pytest.skip("needs git")
    repo = tmp_path / "remote" / "acme" / "tool"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    commits = {}
    for name in ("first", "second", "third", "untagged"):
        git(repo, "commit", "-q", "--allow-empty", "-m", name)
        commits[name] = git(repo, "rev-parse", "HEAD")
        if name == "first":
            git(repo, "tag", "v1.0.0")
        if name == "second":
            git(repo, "tag", "v1.0.10")
        if name == "third":
            git(repo, "tag", "-a", "v1.1.0", "-m", "release")
    commits["tag object"] = git(repo, "rev-parse", "refs/tags/v1.1.0")
    assert commits["tag object"] != commits["third"]
    monkeypatch.setattr(pins, "GITHUB", str(tmp_path / "remote"))
    monkeypatch.setattr(pins, "PAUSE_S", 0)
    return commits


def project(tmp_path: Path, *lines: str) -> Path:
    """A project folder with one workflow that has these `uses:` lines."""
    root = tmp_path / "project"
    (root / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    body = "".join(f"      - {line}\n" for line in lines)
    (root / ".github" / "workflows" / "ci.yml").write_text(f"jobs:\n  job:\n    steps:\n{body}", encoding="utf-8")
    return root


def problems(root: Path) -> list[str]:
    return pins.check(pins.read_pins(root))[0]


# --- this repository's workflows, without asking GitHub ------------------------------------------


def uses_in(node) -> list[str]:
    if isinstance(node, dict):
        return [v for k, v in node.items() if k == "uses"] + [u for v in node.values() for u in uses_in(v)]
    if isinstance(node, list):
        return [u for item in node for u in uses_in(item)]
    return []


def test_it_reads_every_uses_the_workflows_have():
    """The script reads the files as text. Whatever spelling of `uses:` a YAML parser finds and
    the script does not would go unchecked in CI, so it fails here."""
    files = pins.workflow_files(ROOT)
    assert {p.name for p in (ROOT / ".github" / "workflows").iterdir()} <= {p.name for p in files}
    by_yaml = Counter()
    for path in files:
        for value in uses_in(yaml.safe_load(path.read_text(encoding="utf-8"))):
            by_yaml[(path.relative_to(ROOT).as_posix(), value)] += 1
    by_script = Counter((pin.file, pin.value) for pin in pins.read_pins(ROOT))
    assert by_script == by_yaml
    assert sum(by_yaml.values()) >= 50


def test_every_action_here_can_be_compared_with_its_tag():
    """Offline half of the check: each `uses:` is this repository's own code or a full commit ID
    with a full version in its comment."""
    found = pins.read_pins(ROOT)
    local = [pin for pin in found if pins.is_local(pin)]
    assert [pin.value for pin in local] == ["./.github/workflows/ci.yml"]
    for pin in found:
        if pin not in local:
            repo, tag, commit = pins.wanted(pin)
            assert pins.COMMIT.fullmatch(commit) and pins.VERSION.fullmatch(tag) and repo.count("/") == 1, pin


# --- reading the lines ---------------------------------------------------------------------------

SHA = "3d3c42e5aac5ba805825da76410c181273ba90b1"


@pytest.mark.parametrize(
    ("line", "value", "comment"),
    [
        (f"      - uses: actions/checkout@{SHA} # v7.0.1", f"actions/checkout@{SHA}", "v7.0.1"),
        (f"        uses: actions/checkout@{SHA} # v7.0.1", f"actions/checkout@{SHA}", "v7.0.1"),
        (f"  uses:   actions/checkout@{SHA}    #v7.0.1  ", f"actions/checkout@{SHA}", "v7.0.1"),
        (f'      - uses: "actions/checkout@{SHA}" # v7.0.1', f"actions/checkout@{SHA}", "v7.0.1"),
        (f"      - uses: 'actions/checkout@{SHA}' # v7.0.1", f"actions/checkout@{SHA}", "v7.0.1"),
        (f"      - uses: actions/checkout@{SHA} # v7.0.1 (node24)", f"actions/checkout@{SHA}", "v7.0.1 (node24)"),
        (f"      - uses: actions/checkout@{SHA}", f"actions/checkout@{SHA}", ""),
        ("      - uses: actions/checkout@v7 # v7.0.1", "actions/checkout@v7", "v7.0.1"),
        ("    uses: ./.github/workflows/ci.yml # zizmor: ignore[x]", "./.github/workflows/ci.yml", "zizmor: ignore[x]"),
    ],
)
def test_a_uses_line_is_read_with_its_comment(tmp_path, line, value, comment):
    root = tmp_path / "project"
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "one.yaml").write_text(f"name: x\n{line}\n", encoding="utf-8")
    (pin,) = pins.read_pins(root)
    assert (pin.file, pin.line, pin.value, pin.comment) == (".github/workflows/one.yaml", 2, value, comment)


def test_other_lines_are_no_uses_lines(tmp_path):
    root = tmp_path / "project"
    (root / ".github" / "workflows").mkdir(parents=True)
    text = f"# uses: actions/checkout@{SHA} # v7.0.1\nrun: echo uses: x\nsuffuses: a/b@{SHA} # v1.0.0\n"
    (root / ".github" / "workflows" / "one.yml").write_text(text, encoding="utf-8")
    (root / ".github" / "notes.txt").write_text(f"uses: a/b@{SHA} # v1.0.0\n", encoding="utf-8")
    assert pins.read_pins(root) == []


def test_actions_kept_in_the_repository_are_read_too(tmp_path):
    root = tmp_path / "project"
    (root / ".github" / "actions" / "setup").mkdir(parents=True)
    (root / ".github" / "actions" / "setup" / "action.yml").write_text(f"runs:\n  steps:\n    - uses: a/b@{SHA} # v1.0.0\n", encoding="utf-8")
    assert [(pin.file, pin.line) for pin in pins.read_pins(root)] == [(".github/actions/setup/action.yml", 3)]


@pytest.mark.parametrize(
    ("value", "comment", "expected"),
    [
        (f"actions/checkout@{SHA}", "v7.0.1", ("actions/checkout", "v7.0.1", SHA)),
        (f"actions/checkout@{SHA}", "7.0.1", ("actions/checkout", "7.0.1", SHA)),
        (f"actions/checkout@{SHA}", "v7.0.1 (node24)", ("actions/checkout", "v7.0.1", SHA)),
        (f"github/codeql-action/init@{SHA}", "v4.31.2", ("github/codeql-action", "v4.31.2", SHA)),
        (f"acme/tool/.github/workflows/build.yml@{SHA}", "v1.0.0", ("acme/tool", "v1.0.0", SHA)),
        ("actions/checkout@v7", "v7.0.1", "full commit ID"),
        ("actions/checkout@v7.0.1", "v7.0.1", "full commit ID"),
        ("actions/checkout@main", "v7.0.1", "full commit ID"),
        (f"actions/checkout@{SHA[:39]}", "v7.0.1", "full commit ID"),
        (f"actions/checkout@{SHA}0", "v7.0.1", "full commit ID"),
        (f"actions/checkout@{SHA.upper()}", "v7.0.1", "full commit ID"),
        (f"actions/checkout@{SHA}", "", "needs its release as a comment"),
        (f"actions/checkout@{SHA}", "v7", "needs its release as a comment"),
        (f"actions/checkout@{SHA}", "v7.0", "needs its release as a comment"),
        (f"actions/checkout@{SHA}", "latest", "needs its release as a comment"),
        (f"actions/checkout@{SHA}", "release v7.0.1", "needs its release as a comment"),
        (f"actions/checkout@{SHA}", "v7.0.1^{}", "needs its release as a comment"),
        (f"actions/checkout@{SHA}", "v7.0.*", "needs its release as a comment"),
        ("docker://alpine@sha256:" + "a" * 64, "v3.20.0", "is no action in a repository"),
        ("actions/checkout", "v7.0.1", "is no action in a repository"),
        (f"checkout@{SHA}", "v7.0.1", "is no action in a repository"),
    ],
)
def test_what_is_compared_and_what_is_refused_before_asking(value, comment, expected):
    result = pins.wanted(pins.Pin("ci.yml", 1, value, comment))
    if isinstance(expected, tuple):
        assert result == expected
    else:
        assert isinstance(result, str) and expected in result


# --- real git against local repositories ---------------------------------------------------------


def test_a_tag_gives_its_commit_also_through_an_annotated_tag(remote):
    assert pins.tag_commits("acme/tool", {"v1.0.0", "v1.0.10", "v1.1.0", "v9.9.9"}) == {
        "v1.0.0": remote["first"],
        "v1.0.10": remote["second"],
        "v1.1.0": remote["third"],
    }


def test_pins_that_are_their_release_pass(tmp_path, remote):
    root = project(
        tmp_path,
        f"uses: acme/tool@{remote['first']} # v1.0.0",
        f"uses: acme/tool/sub/action@{remote['second']} # v1.0.10",
        f"uses: acme/tool@{remote['third']} # v1.1.0",
        "uses: ./.github/actions/own",
    )
    assert pins.check(pins.read_pins(root)) == ([], 3)


def test_a_comment_that_names_another_release_fails(tmp_path, remote):
    root = project(tmp_path, f"uses: acme/tool@{remote['first']} # v1.1.0", f"uses: acme/tool@{remote['third']} # v1.1.0")
    assert problems(root) == [
        f".github/workflows/ci.yml:4: acme/tool@{remote['first']} is not v1.1.0: acme/tool's tag v1.1.0 is commit {remote['third']}"
    ]


def test_a_commit_without_a_release_fails_whatever_the_comment_says(tmp_path, remote):
    root = project(tmp_path, f"uses: acme/tool@{remote['untagged']} # v1.1.0")
    (problem,) = problems(root)
    assert "is not v1.1.0" in problem and remote["third"] in problem


def test_a_commit_the_repository_never_had_fails(tmp_path, remote):
    """What a fork's commit under the parent's name looks like from here: a full ID that is no tag."""
    root = project(tmp_path, f"uses: acme/tool@{'0' * 40} # v1.0.0")
    (problem,) = problems(root)
    assert "is not v1.0.0" in problem


def test_the_id_of_the_tag_object_is_not_the_release(tmp_path, remote):
    root = project(tmp_path, f"uses: acme/tool@{remote['tag object']} # v1.1.0")
    (problem,) = problems(root)
    assert "is not v1.1.0" in problem and remote["third"] in problem


def test_a_release_that_does_not_exist_fails(tmp_path, remote):
    """Also when a longer tag starts the same way: v1.0.1 is not v1.0.10."""
    root = project(tmp_path, f"uses: acme/tool@{remote['second']} # v1.0.1")
    assert problems(root) == [f".github/workflows/ci.yml:4: acme/tool@{remote['second']} names v1.0.1, but acme/tool has no tag v1.0.1"]


def test_a_branch_named_like_the_tag_does_not_count(tmp_path, remote):
    """git matches a pattern at the end of a name, so `refs/heads/refs/tags/v2.0.0` is listed for
    `refs/tags/v2.0.0`. A branch moves; it is no release."""
    repo = Path(pins.GITHUB) / "acme" / "tool"
    git(repo, "branch", "refs/tags/v2.0.0", remote["untagged"])
    git(repo, "branch", "refs/tags/v1.0.0", remote["untagged"])
    assert "refs/heads/refs/tags/v2.0.0" in subprocess.run(
        ["git", "ls-remote", str(repo), "refs/tags/v2.0.0"], capture_output=True, text=True, check=True
    ).stdout
    root = project(tmp_path, f"uses: acme/tool@{remote['untagged']} # v2.0.0", f"uses: acme/tool@{remote['untagged']} # v1.0.0")
    first, second = problems(root)
    assert "has no tag v2.0.0" in first
    assert "is not v1.0.0" in second and remote["first"] in second
    root = project(tmp_path, f"uses: acme/tool@{remote['first']} # v1.0.0")
    assert problems(root) == []


def test_lines_that_cannot_be_compared_fail_without_asking(tmp_path, remote, monkeypatch):
    monkeypatch.setattr(pins, "ls_remote", lambda url, refs: pytest.fail("asked"))
    root = project(tmp_path, "uses: acme/tool@v1 # v1.0.0", f"uses: acme/tool@{remote['first']}", "uses: docker://alpine:3.20 # v3.20.0")
    found, compared = pins.check(pins.read_pins(root))
    assert compared == 0
    assert [p.split(" ", 2)[0] for p in found] == [".github/workflows/ci.yml:4:", ".github/workflows/ci.yml:5:", ".github/workflows/ci.yml:6:"]
    assert "full commit ID" in found[0] and "needs its release as a comment" in found[1] and "is no action in a repository" in found[2]


def test_only_actions_of_this_repository_are_skipped(tmp_path, remote, monkeypatch):
    """`./...` is the code under review. Anything else that is no owner/name@commit fails."""
    monkeypatch.setattr(pins, "ls_remote", lambda url, refs: pytest.fail("asked"))
    root = project(
        tmp_path,
        "uses: ./.github/actions/own",
        "uses: ./",
        "uses: ../outside/action",
        "uses: .github/actions/own",
        f"uses: tool@{remote['first']} # v1.0.0",
    )
    found = pins.read_pins(root)
    assert [pins.is_local(pin) for pin in found] == [True, True, False, False, False]
    assert [p.split(" ", 2)[0] for p in pins.check(found)[0]] == [f".github/workflows/ci.yml:{n}:" for n in (6, 7, 8)]


def test_a_repository_that_cannot_be_asked_fails_its_pins_and_no_others(tmp_path, remote):
    root = project(tmp_path, f"uses: acme/tool@{remote['first']} # v1.0.0", f"uses: acme/gone@{remote['first']} # v1.0.0")
    found, compared = pins.check(pins.read_pins(root))
    assert compared == 1
    (problem,) = found
    assert f"acme/gone@{remote['first']} could not be compared with acme/gone's tag v1.0.0" in problem
    assert "exit code 128, tried 3 times" in problem


# --- how git is asked ----------------------------------------------------------------------------


class Recorder:
    """Stands in for subprocess.run and answers with the given results in turn."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def __call__(self, command, **options):
        self.calls.append((command, options))
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return subprocess.CompletedProcess(command, *result)


def test_git_is_asked_for_exactly_the_tags_without_credentials(monkeypatch):
    answer = f"{'a' * 40}\trefs/tags/v1.14.3\n{'b' * 40}\trefs/tags/v1.14.3^{{}}\n{'c' * 40}\trefs/tags/v2.0.0\n"
    run = Recorder((0, answer, ""))
    monkeypatch.setattr(pins.subprocess, "run", run)
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")
    assert pins.tag_commits("pypa/gh-action-pypi-publish", {"v2.0.0", "v1.14.3"}) == {"v1.14.3": "b" * 40, "v2.0.0": "c" * 40}
    ((command, options),) = run.calls
    assert command == [
        "git", "-c", "credential.helper=", "ls-remote", "https://github.com/pypa/gh-action-pypi-publish",
        "refs/tags/v1.14.3", "refs/tags/v1.14.3^{}", "refs/tags/v2.0.0", "refs/tags/v2.0.0^{}",
    ]  # fmt: skip
    assert options["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert options["timeout"] == 30
    # outside this checkout, whose git settings may hold the token a checkout step left there
    assert Path(options["cwd"]).resolve() == Path(tempfile.gettempdir()).resolve()
    assert ROOT.resolve() not in [Path(options["cwd"]).resolve(), *Path(options["cwd"]).resolve().parents]


@pytest.mark.parametrize(
    "answer",
    [
        "not a listing\n",
        f"{'a' * 39}\trefs/tags/v1.0.0\n",
        f"{'A' * 40}\trefs/tags/v1.0.0\n",
        f"{'a' * 40} refs/tags/v1.0.0\n",
        f"{'a' * 40}\trefs/tags/v1.0.0\nwarning: something\n",
    ],
)
def test_an_answer_that_is_no_listing_fails(monkeypatch, answer):
    monkeypatch.setattr(pins.subprocess, "run", Recorder((0, answer, "")))
    with pytest.raises(pins.LookupFailed, match="can't read"):
        pins.tag_commits("acme/tool", {"v1.0.0"})


def test_a_failed_lookup_is_tried_again(monkeypatch):
    monkeypatch.setattr(pins, "PAUSE_S", 0)
    run = Recorder((128, "", "fatal: unable to access"), subprocess.TimeoutExpired("git", 30), (0, f"{'a' * 40}\trefs/tags/v1.0.0\n", ""))
    monkeypatch.setattr(pins.subprocess, "run", run)
    assert pins.tag_commits("acme/tool", {"v1.0.0"}) == {"v1.0.0": "a" * 40}
    assert len(run.calls) == 3


def test_it_waits_between_tries_and_gives_up_after_the_third(monkeypatch):
    waits = []
    monkeypatch.setattr(pins.time, "sleep", waits.append)
    run = Recorder(*[subprocess.TimeoutExpired("git", 30)] * 3)
    monkeypatch.setattr(pins.subprocess, "run", run)
    with pytest.raises(pins.LookupFailed, match=r"no answer within 30 s, tried 3 times"):
        pins.ls_remote("https://github.com/acme/tool", ["refs/tags/v1.0.0"])
    assert len(run.calls) == 3 and waits == [3.0, 3.0]


def test_a_failure_says_nothing_git_printed(monkeypatch):
    """git's own error text can repeat a URL; the exit code is enough to act on."""
    monkeypatch.setattr(pins, "PAUSE_S", 0)
    monkeypatch.setattr(pins.subprocess, "run", Recorder(*[(128, "out-text", "fatal: err-text https://user:secret@host/")] * 3))
    with pytest.raises(pins.LookupFailed) as raised:
        pins.ls_remote("https://github.com/acme/tool", ["refs/tags/v1.0.0"])
    assert str(raised.value) == "git ls-remote ended with exit code 128, tried 3 times"


def test_a_missing_git_is_explained(monkeypatch):
    monkeypatch.setattr(pins.subprocess, "run", Recorder(FileNotFoundError(2, "No such file or directory")))
    with pytest.raises(pins.LookupFailed, match="git could not be started"):
        pins.ls_remote("https://github.com/acme/tool", ["refs/tags/v1.0.0"])


# --- the command ---------------------------------------------------------------------------------


def test_the_command_passes_with_one_line(tmp_path, remote, capsys):
    root = project(tmp_path, f"uses: acme/tool@{remote['first']} # v1.0.0", f"uses: acme/tool@{remote['third']} # v1.1.0")
    pins.main([], root)
    out, err = capsys.readouterr()
    assert out == "check_action_pins: all 2 pinned `uses:` lines are the release their comment names\n" and err == ""


def test_the_command_fails_and_lists_every_problem(tmp_path, remote, capsys):
    root = project(
        tmp_path,
        f"uses: acme/tool@{remote['first']} # v1.0.0",
        f"uses: acme/tool@{remote['first']} # v1.1.0",
        "uses: acme/tool@main",
    )
    with pytest.raises(SystemExit) as raised:
        pins.main([], root)
    message = raised.value.code
    assert isinstance(message, str)  # a text as exit code: Python prints it to stderr and exits 1
    assert message.splitlines()[0] == "check_action_pins: 2 of 3 `uses:` lines failed"
    assert ".github/workflows/ci.yml:5: " in message and ".github/workflows/ci.yml:6: " in message
    assert ".github/workflows/ci.yml:4: " not in message
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("lines", [(), ("uses: ./.github/actions/own",)])
def test_finding_nothing_to_check_is_a_failure(tmp_path, lines):
    """A check that reads no line would pass forever, for example after the workflows moved."""
    with pytest.raises(SystemExit) as raised:
        pins.main([], project(tmp_path, *lines))
    assert "found no pinned action" in raised.value.code


def test_the_script_runs_main_when_started():
    """With an argument it stops before it asks anything, so this needs no network."""
    result = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, check=False)
    assert result.returncode == 2 and "usage: check_action_pins.py" in result.stderr
    assert result.stdout == ""
