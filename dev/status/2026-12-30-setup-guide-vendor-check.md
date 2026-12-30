# 2026-12-30, setup guide checked against the vendor pages

Follow-up to the six new apps: another model's list of 13 outdated points in `docs/clients.md` was checked point by point on the vendors' own pages. What held up is in the guide now.

Changed: Gemini CLI (free tier and Google One moved to Antigravity CLI; `"timeout": 600000`), JetBrains (Air; AI Assistant ends 8 January 2027; the Junie IDE plugin is retiring), ChatGPT on the web (Business, Enterprise and Edu only, not on phones), ChatGPT desktop (Work needs a paid plan, Linux preview, Intel Mac end date), Cursor (renamed Grok Build), Claude Desktop (newer Settings layout, Linux path), Kiro (sign in first), Goose, OpenCode (2 second wait), AnythingLLM (`anythingllm.timeout`), Continue (`connectionTimeout`), Qwen Code, Claude Code (plan needed), Jan Agent (separate install). New sections: Mistral Vibe and Raycast. Two README lines. `tests/test_clients.py` holds the new limits; the Codex limit test now reads only the Codex section, because Vibe's TOML uses a list.

Measured: reel-lens (mcp 2.3.0) answers `server/discover` with protocol 2026-07-28, so OpenCode's advice to set `"protocol": "legacy"` for older servers does not apply. `vibe mcp add` 3.2.8 (offline, no account) accepts `--arg=--python=3.13` and refuses the form with a space, and writes no time limits.

Read, not measured: everything else, including every menu path. Not tested: any of these apps running reel-lens.

Open: whether junie.jetbrains.com still serves the old plugin page (the build network blocks the host; the link is gone from the guide). Whether `kiro-cli mcp add` fails without a sign-in (reported by the other model, not repeated). Where Edit Config sits in Claude Desktop's newer Settings layout (undocumented). The 19 translated READMEs still name the old Claude Desktop menu path and only "Cursor". The installer's texts say "Work" without saying it needs a paid plan.
