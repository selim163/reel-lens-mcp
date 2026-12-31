"""Count this repository's open security alerts, and fail when one of them is not judged yet.

    GH_TOKEN=<token> python -I scripts/security_alerts.py --repo selim163/reel-lens-mcp --commit <commit on main>

.github/workflows/security-alerts.yml runs it. Anyone can read that log, so it prints numbers and
fixed words only: no rule, no package, no file and nothing GitHub answered.

- Code scanning: the open alerts on main, counted once CodeQL has finished with the commit. Before
  that the list still shows the state of the commit before. Nothing says that new alerts are listed
  in the same moment, so they are counted twice, PAUSE_S apart, and the higher number stands. Should
  the list lag, a run right after a commit that closes an alert can still count it; run it again.
- Dependabot: the open alerts. One listed in JUDGED counts as judged as long as no repaired version
  exists. GitHub does not say whether it has looked at a uv.lock that came to main just now; then
  the next daily run sees it.
- Secret scanning: never checked. GitHub gives the token of a workflow no right to read that list
  ("Workflow syntax", permissions, read 2026-12-30), so someone has to look at the page.

A list that can't be read is NOT CHECKED, never 0, and fails the run too, except secret scanning,
which would fail every run. Standard library only.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import time
import urllib.error
import urllib.request

API = "https://api.github.com"
MAIN = "refs/heads/main"
LANGUAGES = {"/language:actions", "/language:python"}  # CodeQL's default setup sends one analysis for each
WAIT_S = 20 * 60  # for CodeQL; its last 100 runs on main took 42 s to 4:13 minutes (2026-12-30)
PAUSE_S = 30
TRIES = 3
TIMEOUT_S = 30

# Alerts judged harmless for reel-lens, by advisory. Only while no repaired version exists: from then
# on the alert counts as new, and the way out is the update. The same as the exceptions of pip-audit
# in ci.yml, where the reason is (tests/test_ci.py compares them).
JUDGED = {"GHSA-rr9w-vmjp-9cg9": {"cve": "CVE-2026-137940", "package": "pillow", "manifest": "uv.lock"}}


class NotChecked(Exception):
    """A list could not be read. The text is shown, so it holds fixed words or a status code only."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect counts as an error: urllib would send the token along to wherever it leads."""

    def redirect_request(self, *args, **kwargs):
        return None


def read(repo: str, path: str) -> tuple[list[dict], bool]:
    """The entries of a list, and whether GitHub has more than fit into one answer."""
    request = urllib.request.Request(f"{API}/repos/{repo}/{path}&per_page=100", headers={
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
        "User-Agent": "reel-lens-security-alerts",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    for attempt in range(1, TRIES + 1):
        try:
            with urllib.request.build_opener(NoRedirect).open(request, timeout=TIMEOUT_S) as response:
                entries, link = json.load(response), response.headers.get("Link", "")
        except urllib.error.HTTPError as error:
            why, again = f"HTTP {error.code}", error.code >= 500 or error.code == 429
        except (OSError, http.client.HTTPException, ValueError):
            why, again = "no usable answer", True
        else:
            if isinstance(entries, list):
                return entries, 'rel="next"' in link
            why, again = "unexpected answer", False
        if not again or attempt == TRIES:
            raise NotChecked(why)
        time.sleep(5 * attempt)


def open_alerts(repo: str, path: str) -> list[dict]:
    alerts, more = read(repo, path)
    if more:
        raise NotChecked("more than 100 are open")
    if any(alert["state"] != "open" for alert in alerts):
        raise NotChecked("unexpected answer")
    return alerts


def analysed(repo: str, commit: str) -> bool:
    """Whether CodeQL's results for this commit are in, for every language."""
    errors = {}
    for analysis in read(repo, f"code-scanning/analyses?ref={MAIN}")[0]:  # the newest first
        if analysis["commit_sha"] == commit:
            errors.setdefault(analysis["category"], analysis["error"])
    if any(errors.get(language) for language in LANGUAGES):
        raise NotChecked("CodeQL reports an error")
    return LANGUAGES <= errors.keys()


def code_scanning(repo: str, commit: str) -> tuple[int, int]:
    """How many alerts are open, and how many of them are judged (none: judge one by dismissing it)."""
    deadline = time.monotonic() + WAIT_S
    while not analysed(repo, commit):
        if time.monotonic() >= deadline:
            raise NotChecked("CodeQL has not finished with this commit")
        time.sleep(PAUSE_S)
    path = f"code-scanning/alerts?state=open&ref={MAIN}"
    first = len(open_alerts(repo, path))
    time.sleep(PAUSE_S)
    return max(first, len(open_alerts(repo, path))), 0


def is_judged(alert: dict) -> bool:
    judged = JUDGED.get(alert["security_advisory"]["ghsa_id"])
    return (
        judged is not None
        and alert["dependency"]["package"]["name"].lower() == judged["package"]
        and alert["dependency"]["manifest_path"] == judged["manifest"]
        and alert["security_vulnerability"]["first_patched_version"] is None
    )


def dependabot(repo: str, commit: str) -> tuple[int, int]:
    alerts = open_alerts(repo, "dependabot/alerts?state=open")
    return len(alerts), sum(map(is_judged, alerts))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    lines, failed = [], False
    for name, count in (("Code scanning", code_scanning), ("Dependabot", dependabot)):
        try:
            found, judged = count(args.repo, args.commit)
        except (NotChecked, LookupError, TypeError, AttributeError) as error:
            why = error if isinstance(error, NotChecked) else "unexpected answer"
            lines.append(f"{name}: NOT CHECKED ({why})")
            failed = True
        else:
            lines.append(f"{name}: {found} open, {judged} judged before, {found - judged} new")
            failed |= found > judged
    lines.append("Secret scanning: NOT CHECKED (a workflow has no right to read this list, look at the page)")
    lines.append(f"The alerts themselves: https://github.com/{args.repo}/security")
    print("\n".join(lines))
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as file:
            file.write("".join(f"- {line}\n" for line in lines))
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
