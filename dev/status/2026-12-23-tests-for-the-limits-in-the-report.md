# 2026-12-23, tests for the limits in the report

- What: four tests at the end of `tests/test_report.py` for limits in `report.py` that no test noticed when they were off by one: a caption of exactly `CAPTION_LIMIT` characters, a title of exactly `FIELD_LIMIT`, unsure lines that fill exactly half of the transcript's time, and exactly `MISSED_LISTED` missed places. No change under `src/`, no changelog entry (users notice nothing).
- Who: the tests were written by Codex (OpenAI) in a separate copy of the repository, on a task from Claude. Claude read the whole diff, checked it with the rules of the merge gate for test changes, ran it and brought it here unchanged.
- Measured: before, each of the four comparisons could be changed (`>` to `>=`, `<=` to `<`, `>=` to `>`) and `tests/test_report.py` stayed green. Now each change fails exactly one test, the one meant for it. This was run without a network, without credentials and as a user without rights, on Linux with Python 3.13.
- Also measured: the whole suite with the change in the same sandbox, 2534 passed, 54 skipped, 11 failed. The same 11 fail there on unchanged `main` f98dcc3, nine because the package isn't installed in the sandbox, two about child processes left behind (cause not looked into); outside it all 11 pass on `main`. None of them touches the changed file.
- Not tested: nothing by hand on Windows and macOS; CI runs them there.
- Open: nothing.
