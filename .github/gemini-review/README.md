# Gemini review (report only)

`.github/workflows/gemini-review.yml` lets Gemini read the diff of pull requests we mark and
writes its verdict as a check run named `reel-lens-gemini-review` on the pull request's head.
It is a third, independent voice next to the other reviews. The verdict is untrusted model
output: one signal among others, and never the independent review a merge needs, because Gemini
sees only the diff, without tools or tests. The merge gate does not count it (it counts only
`reel-lens-review`); whether it ever does is a separate, reviewed change to the gate.

## What it does

Every four hours (minute 41) and by hand, from `main` only, in three jobs:

1. `collect`, with the workflow's own read-only token:
   - stops unless the environment `gemini-review` exists and lets exactly the branch `main` use
     it (one branch rule, `main`); GitHub would create a missing environment without any rule for
     a job that names it;
   - stops after 8 runs of this workflow on one day (UTC), whatever their result;
   - picks at most 4 open pull requests against `main` with the label `review:gemini`, from a
     branch of this repository (no forks), not Dependabot's, least recently updated first, whose
     head has no verdict yet;
   - fetches each diff as text through GitHub's compare API: no pull request code is checked out
     or run. More than 150,000 characters of diff or more than 100 files: "too large", no call.
     A transfer that ends early is an error, never a shorter diff: the pull request waits for the
     next run.
2. `review`, in the environment `gemini-review` with the secret `GEMINI_API_KEY` and no GitHub
   token: one call per pull request to the Gemini API (model `gemini-helium`, key in a header,
   never in the URL). Title, description and diff sit inside a random fence marked as untrusted
   data. A 5xx is tried once more after 30 s; a 429 ends the calls of the run. The log holds only
   the status code, Google's error status, why the model stopped and the token counts. White space
   around the key is dropped; a key that still holds a space, a line break or a character
   outside ASCII stops the job and is never shown.
3. `report`, in the environment `gate` with the reel-lens-gate app's token (`checks: write`):
   checks each answer against a strict schema (exactly the keys `commit`, `verdict`, `findings`;
   `commit` equal to the head; at most 20 findings, each in a changed file; a `high` finding
   means `fail`; no text or Markdown around the JSON, no NaN, no repeated keys) and writes one
   check run: `pass` is success, `fail` is failure, anything else is neutral with the reason
   ("no signal: rate limited", "API error", "answer cut off", "time budget used up", "review job
   failed", "invalid output" or "too large"). Findings sit in a code fence nothing can close, without
   control characters and with `@` replaced, so nobody is mentioned.

A head is reviewed once. A head without a signal because of a rate limit, an API error, an answer
cut off at the token limit, the time budget or a failed review job is tried again, at most three
times; "too large" and "invalid output" are final. It never comments, labels, approves or merges.

A green run is no proof of a review: its summary names the pull requests it took, or says
"Nothing was reviewed" and why. Without the environment, its branch rule or a usable key, the
run's page also shows that as a warning or an error.

## Set up

In this order: the environment `gemini-review` with the one branch rule `main` and the secret
`GEMINI_API_KEY`, then the workflow on `main`, then the label. With a label but no key the job
`review` fails, and after three such runs that head is not tried again.

## Who sets the label

Only people with write access can set labels, so only we can. The label goes on our own pull
requests, never on a security fix before its release: Google would read the fix before users
can install it.

## What goes to Google

The diff, title and description of pull requests with the label, which are public anyway. The
key comes from a Google Cloud project without billing, so the free tier's terms apply: Google
may use the content to improve its products and people may read it. In the EEA, Switzerland and
the UK the data terms of the paid services apply. At most 32 reviews a day (8 runs of 4;
re-running a finished run comes on top), each with one retry after a server error.

## Stop

- Set the repository variable `GATE_HALT` to `1`: every job skips (it stops the gate too).
- Disable the workflow "Gemini review" in the Actions tab.
- Delete the secret `GEMINI_API_KEY` or the environment `gemini-review`.

## Run the tests

```
python -m pytest -q .github/gemini-review/test_review.py    # offline
```

CI job `gate-tests` runs these tests; `tests/test_ci.py` holds the workflow's triggers, rights
and secrets in place.
