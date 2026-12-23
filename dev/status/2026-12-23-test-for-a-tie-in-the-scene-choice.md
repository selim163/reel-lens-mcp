# 2026-12-23, test for a tie in the scene choice

- What: one test at the end of `tests/test_frames.py`. `_select` in `frames.py` chooses scenes with protection against long gaps and by the original rule, and keeps the original selection when both leave the same longest gap. No test noticed when that comparison was changed from `<=` to `<`. No change under `src/`, no changelog entry (users notice nothing).
- Who: the test was written by Codex (OpenAI) in a separate copy of the repository, on a task from Claude. Claude read the whole diff, checked it with the rules of the merge gate for test changes, ran it and brought it here unchanged.
- Measured: with `<` instead of `<=` exactly this test fails and the other 75 of the file pass; on Linux with Python 3.13, in a sandbox without a network, without credentials and as a user without rights. The whole suite there: 2535 passed, 54 skipped, 11 failed, the same 11 as on unchanged `main` f98dcc3 (see the note on the limits in the report of the same day).
- Not tested: nothing by hand on Windows and macOS; CI runs them there.
- Open: nothing.
