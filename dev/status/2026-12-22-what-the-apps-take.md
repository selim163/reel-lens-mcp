# 2026-12-22, what the apps take

## What changed

- `apps.py` (new) holds what is known of the AI apps: how large an answer may be, in bytes and tokens, and how long a call may wait. The server reads the app's name from the MCP handshake (`_app`); an app that is not on the list gets the careful value.
- `fit_pictures`: pictures and text together stay under 1,000,000 bytes, Base64 included. What small pictures leave free goes to the large ones; quality goes down first (82 to 50), then the size. Claude Code gets 12 MB.
- With pictures, the transcript is cut so that an answer stays under 25,000 tokens (counted as UTF-8 bytes divided by 3, and pixels divided by 750); the existing sentence names the call for the rest.
- `watch_video` and `watch_file` carry `anthropic/maxResultSizeChars` = 100,000.
- Default length limit 240 minutes instead of 20, at most 480; the expected time is in the report; `call_seconds` lets calls with `transcript_from` wait longer in Claude Code and Claude Desktop.

## Read (22 December 2026)

- claude.com/docs/connectors/building: claude.ai and Claude Desktop take about 150,000 characters per result and 240 s per call. The page is about remote servers.
- Reports of a limit of 1 MB in Claude Desktop, local servers included: anthropics/claude-ai-mcp#643 ("result exceeds maximum length of 1048576"), floriankimmel/runalyze-mcp-server#1 ("Tool result is too large. Maximum size is 1MB."), modelcontextprotocol discussion 1204. None says whether it counts per picture or for the whole answer; reel-lens keeps the whole answer below it.
- code.claude.com/docs/en/mcp: 25,000 tokens, 50,000 characters for text alone unless the tool names more, about 28 hours per call.

## Measured (4 CPU cores, Linux)

- An answer on the wire with 6 photo-like frames of 1024 x 576: 1,705,113 bytes before, 868,993 now; with 12 frames 841,821.
- Twelve frames full of 12 px text have 256 KB each. For one megabyte they shrink to 563 pixels, where such text can't be read: hence the exception for Claude Code and the sentence in the report.
- 8 hours of sound, model tiny: peak 4.2 GB, first words after 112 s.

## Not tested

- Claude Desktop itself: neither the refusal nor the name it gives (`claude-ai` is assumed; with another name it gets the careful values, so 25 s per call).
- A real video of several hours from a link. With 500 MB as the largest download, it comes in a small version.

## Open

- Other apps' limits for the size of an answer are unknown. WebP would hold more detail per byte than JPEG, but not every app may take it.
