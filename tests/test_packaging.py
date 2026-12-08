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
