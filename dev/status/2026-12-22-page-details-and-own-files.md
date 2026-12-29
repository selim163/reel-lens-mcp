# 2026-12-22, page details and own files

Two commits: what the site says about a video, and what the file tools take. On top of `2026-12-22-what-the-apps-take.md`.

## What changed

- `details.py` (new): chapters, place, music, the moment a link points to, an example link to a moment, and which video of a post this is (`VideoMeta.details`). Chapters, place and music are other people's words and stand only in the fenced block, with limits (100 characters per chapter, 3,000 for the list, 200 for the others). The lines outside the block are our own words with numbers and a link made of the site's fixed address and an id that has to match in full.
- yt-dlp drops the place of a TikTok, and place and music of an Instagram post. `complete` wraps `TikTokIE._parse_aweme_video_web` and `InstagramIE._extract_product`, which are not part of yt-dlp's interface: when a method or a field is gone, the video comes without them, and the log says so.
- `Lists` leaves out the items of a post that have no stream (photos) before yt-dlp picks from them. Without it, a post that begins with a photo failed.
- `watch_video(number=2)` becomes yt-dlp's `playlist_items`. `link_in` takes a link out of copied text.
- `arguments.py` (new): `Server` overrides `MCPServer.call_tool`, which the SDK's handler calls, and names arguments the tool doesn't have. It answers all the same, because some apps send fields of their own along. `Moment` and `Moments` read `0:03`; the schema still asks for numbers.
- `FILE_SUFFIXES` has 43 endings instead of 7. The ending was never the lock: `open_media` decides by content (`2026-12-16-local-media-files-only.md`) and `_network_path` before any look at the file. Both are unchanged.

## Measured

- Extra text per answer, in characters: a TikTok with its own sound 0, with song and place about 110, a YouTube video 96 (the example link), 20 chapters 655, a post with several videos up to 220. At 4 characters per token that is 0 to 60 tokens for most videos. The tool list grows from 4,366 to 4,615 characters in every chat.
- YouTube's hidden `tags`, on 500 videos of a public data set (2019 and 2020): 97 % have some, 237 characters in the median that neither title nor caption has, mostly repeats in other words, some of them wrong. Left out. Hashtags stand in the caption already.
- GIF, on three files by Pillow, FFmpeg and PyAV with 60 numbered pictures each, equal and unequal times: every moment gave the right picture, with PyAV 19.0.2 and 14.1. The decision of 2026-12-04 in CLAUDE.md to leave GIF out rested on an early version that got the last picture at 0.5 s; that sentence can go.
- RealMedia (`.rm`): in a file by PyAV, 2 of 5 moments gave no picture. Left out.
- Locks: an HLS, a concat and a DASH list under each of the 36 new endings, plain text under each of them (nothing of it shows in an answer), and three forms of a network path for each ending and tool. A text file named `.flac`, `.ac3` or `.eac3` is opened as sound, has none, and the answer says so.

- Whole suite on Linux with Python 3.13: 3,352 passed, 11 skipped. With the oldest allowed versions (Python 3.11, PyAV 14.1, mcp 2.3.0, yt-dlp 2026.7.4) the tests of this work and `test_server.py`: all passed.

## Not tested

- TikTok, Instagram, YouTube, Vimeo, Twitch and Dailymotion themselves: this environment can't reach them. Field names of place and music were read in public code and saved answers of the sites, the form of the links in the sites' help pages.
- Whether answers do link the moments they name because of the example line. If the everyday test shows no effect, the line can go: 96 characters.
- Windows and macOS. Real files of cameras and phones; the samples are made with PyAV, FFmpeg and, for AMR, by hand.

## Open

- CLAUDE.md and AGENTS.md: the lists of files lack `details.py`, `times.py` and `arguments.py`; the GIF sentence (see above). `extension/manifest.json` still says "Watch a video file". All of these are the maintainer's merge.
- Photos of a post can't be shown yet; the report says how many there are.
- Title, artist and chapters inside the user's own files (audio books) are not read.
