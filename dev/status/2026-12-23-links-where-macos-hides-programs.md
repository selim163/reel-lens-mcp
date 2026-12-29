# 2026-12-23, links where macOS hides programs

Small changes on top of the one block for the limits (`limits.py`, `helper.py`).

## Why

macOS sets no limit for the memory of a process, so there the server only looks at what a process takes. When macOS told it nothing, the joint state refused every link. That can happen: macOS doesn't let an app in the App Sandbox list other processes, and [no entitlement changes that](https://developer.apple.com/forums/thread/691857); what such an app starts is locked in with it. Claude Desktop, Cursor and VS Code don't come from the App Store and aren't locked in like that (assumed from how they are distributed, not measured), and Claude Code starts MCP servers [outside its sandbox](https://code.claude.com/docs/en/sandboxing). So it is rare. But nothing of this has run on a Mac yet, and any mistake in how reel-lens asks macOS would have had the same effect on every Mac.

## What changed

- A process tells the server at its start whether it can look at its own memory, which macOS never hides from it. If the server can't look from outside and the system sets no limit, that is enough now: links open, the process ends itself when it takes too much, the time limits hold as before, and the log has a `WARNING`. A process that nothing can measure is still refused.
- That holds on macOS only (`limits.hides_others`). On Linux and Windows a process still doesn't work when both better limits are missing, the look from outside and the one of the system: there something is wrong then.
- `scripts/check_fresh_install.py` and `scripts/check_mcpb.py` turn red at such a warning, so a Mac in CI shows it.
- The message for a process that doesn't start says what to do: restart the app, allow reel-lens in the security program, or save the video and use `watch_file`.
- When there is only no memory, no free process or no open file left for the first process, the server no longer reads a media file itself. It says that there is no room just now and that another try can help. When reel-lens itself is gone, such as after an update, files and links both say to restart the app (`helper.no_room` tells the two apart).
- Without `/bin/sh`, a process says in the log what that means for its end.

## Checked

- Linux, with a copy of reel-lens that sets no limit and hides what macOS hides: links open and give their frames. Where only the list of processes is hidden, 42 hostile answers of a site all ended as before, at 2.6 GB of memory at most.
- Whole suite: 4533 passed, 17 skipped, none red. After it the two messages for missing room and the restriction to macOS came in; the tests of `limits.py`, `helper.py`, `reader.py` and `loader.py` passed again.
- On Linux without both limits the link is refused, as before.
- 25 deliberate faults, one at a time: each one turned a test red. Two tests are stricter for it: a process that has stopped looking at itself no longer passes because its answer makes it look, and no longer hangs the run.

## Open

- `test_a_process_works_for_an_app_that_macos_locks_in` starts a process under `sandbox-exec` with the two rules in question. It runs on macOS only and has not run anywhere yet. If it is red there, look first at whether the rule hides what it should.
- Where macOS hides even what a single process takes, only the process itself looks at its memory, not in the middle of one long step, and what ffmpeg and Deno take isn't seen. Where only the list is hidden, the process measures ffmpeg and Deno one by one and ends them at 4 GB.
- macOS may have a limit after all: [setrlimit takes RLIMIT_DATA there](https://developer.apple.com/forums/thread/702803), but only above what a process has already set aside. Whether it holds, and whether Deno still starts with it, needs a Mac.
