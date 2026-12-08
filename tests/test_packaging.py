import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_hypothesis_examples_stay_out_of_the_sdist():
    """Hypothesis writes a .gitignore of its own into .hypothesis/, which git honours but hatchling
    does not: it reads only the top-level .gitignore, so a local `uv build --sdist` after the tests
    packed the cache until that file named the folder.

    The top-level .gitignore must name `.hypothesis` and hold no negation at all. Hypothesis keeps
    files in several folders (examples/, constants/, patches/, tmp/, ...), so a negation that looks
    unrelated, such as `!constants/` or `!*.gz`, can put cache files back into the sdist.
    """
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    rules = [line.rstrip() for line in lines]
    assert any(rule.removeprefix("/").removesuffix("/") == ".hypothesis" for rule in rules), (
        "list .hypothesis/ in the top-level .gitignore"
    )

    negations = [rule for rule in rules if rule.startswith("!")]
    assert not negations, (
        f"{negations}: hatchling checks every file against .gitignore, so a negation can bring "
        "Hypothesis cache files back into the sdist; check with uv build --sdist and update this test"
    )


def test_sdist_exclude_repeats_every_gitignore_rule():
    """hatchling drops every .gitignore rule when the checkout's own absolute path matches one of
    them (`load_vcs_exclusion_patterns`), so a checkout inside a folder named build, dist, venv or
    .cache packed .env, cookies.txt, videos, .hypothesis/ and .claude/settings.local.json into a
    local `uv build --sdist`. The sdist's own `exclude` is matched against paths inside the project
    only, so pyproject.toml repeats every rule there, and no negation may bring a file back.

    The exclude holds nothing else either: an extra entry such as `tests/` or `*.md` dropped files
    the sdist needs (its test suite, the READMEs) while every check here passed.
    """
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    rules = [line.rstrip() for line in lines if line.strip() and not line.startswith("#")]
    assert rules, "the top-level .gitignore has no rules"

    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    sdist = pyproject["tool"]["hatch"]["build"]["targets"].get("sdist", {})
    exclude = sdist.get("exclude", [])

    missing = [rule for rule in rules if rule not in exclude]
    assert not missing, (
        f"{missing}: add these .gitignore rules to [tool.hatch.build.targets.sdist] exclude in "
        "pyproject.toml, or a local sdist built in a folder named like one of them packs them"
    )

    negations = [pattern for pattern in exclude if pattern.lstrip().startswith("!")]
    assert not negations, f"{negations}: a negation in the sdist exclude can put local files back"

    extra = [pattern for pattern in exclude if pattern not in rules]
    assert not extra, (
        f"{extra}: the sdist exclude holds only the .gitignore rules, because an extra entry can "
        "drop files the sdist needs; check with uv build --sdist and update this test"
    )
