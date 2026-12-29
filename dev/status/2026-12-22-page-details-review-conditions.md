# 2026-12-22, conditions of the review of the page details

Follows `2026-12-22-page-details-and-own-files.md`. The security review of that work asked for three things before it can land.

## What changed

- **Links to files with spaces in their name load again.** `link_in` cuts a link out of copied text, and it also cut `https://nas.example/my video.mp4` down to `https://nas.example/my`. A text counts as one such link when it is a single line that starts with its only `http(s)` address, ends in the ending of a media file or stream (a query may follow), and its first word neither is such a file already nor ends in `/`, `?…` or `#…`. So "https://vm.tiktok.com/abc/ from example.com" and "https://nas.example/a.mp4 is better than b.mp4" still give the link alone.
- `link_in` also takes a backtick and `…` off the end of a link, and keeps wide characters that belong to it: `https://example.com/视频/123` in a sentence was cut to the site's home page.
- **The two methods of yt-dlp that `details.py` wraps get their arguments exactly as yt-dlp gave them,** by position or by name. A yt-dlp that names the first one ended every download with a `TypeError`. When reel-lens can't read them, the page details are missing and the video loads.
- The number of videos goes into a message outside the fenced block only when it is a number.

Not here: a limit for the length of the user's own sound files. It belongs to the change that transcribes long sound in pieces.

## Measured

- Each new test fails without its fix. 14 deliberate faults in the changed lines, 14 caught.
- Whole suite on Linux with Python 3.13: 3,376 passed, 11 skipped. `test_details.py` and `test_download.py` with the oldest allowed versions: passed.

## Open

- `link_in` takes 9 s for a text of 100,000 closing brackets. The text comes from the user's own AI, so nothing is at risk.
