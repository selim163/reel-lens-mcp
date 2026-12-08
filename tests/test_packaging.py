from fnmatch import fnmatchcase
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_hypothesis_examples_stay_out_of_the_sdist():
    """Git honors the .gitignore that Hypothesis writes inside .hypothesis/.

    Hatchling reads only the top-level .gitignore, so a local sdist needs the rule there.
    """
    lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    rules = [line.rstrip() for line in lines]
    assert any(rule.removeprefix("/").removesuffix("/") == ".hypothesis" for rule in rules), (
        "list .hypothesis/ in the top-level .gitignore"
    )

    for rule in rules:
        if rule.startswith("!"):
            pattern = rule[1:].removesuffix("/")
            # A basename or leading **/ can also match names inside the cache.
            anywhere = "/" not in pattern or pattern.removeprefix("/").startswith("**/")
            names = (".hypothesis", "examples", ".gitignore") if anywhere else (".hypothesis",)
            first = pattern.removeprefix("/").removeprefix("**/").split("/", 1)[0]
            assert not any(fnmatchcase(name, first) for name in names), (
                f"{rule} can include Hypothesis cache files in the sdist"
            )
